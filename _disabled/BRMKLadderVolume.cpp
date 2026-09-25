#include "BRMKLadderVolume.h"

#include "Components/BoxComponent.h"
#include "GameFramework/Character.h"
#include "GameFramework/CharacterMovementComponent.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKLadder, Log, All);

ABRMKLadderVolume::ABRMKLadderVolume()
{
	PrimaryActorTick.bCanEverTick = false;
	TopTolerance = 60.0f;

	Trigger = CreateDefaultSubobject<UBoxComponent>(TEXT("Trigger"));
	RootComponent = Trigger;
	Trigger->SetBoxExtent(FVector(60.0f, 60.0f, 200.0f));

	// The volume must only catch overlaps with the character, nothing else:
	// no physics, no blocking, otherwise it would get in the way of movement.
	Trigger->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
	Trigger->SetCollisionObjectType(ECC_WorldDynamic);
	Trigger->SetCollisionResponseToAllChannels(ECR_Ignore);
	Trigger->SetCollisionResponseToChannel(ECC_Pawn, ECR_Overlap);
	Trigger->SetGenerateOverlapEvents(true);
	Trigger->SetHiddenInGame(true);
	Trigger->SetMobility(EComponentMobility::Static);
}

void ABRMKLadderVolume::BeginPlay()
{
	Super::BeginPlay();
	if (Trigger != nullptr)
	{
		Trigger->OnComponentBeginOverlap.AddDynamic(this, &ABRMKLadderVolume::HandleBeginOverlap);
		Trigger->OnComponentEndOverlap.AddDynamic(this, &ABRMKLadderVolume::HandleEndOverlap);
	}
}

void ABRMKLadderVolume::EndPlay(const EEndPlayReason::Type Reason)
{
	// If the level unloads while someone is inside, the movement mode has to be
	// restored - otherwise the character is left flying.
	for (const TWeakObjectPtr<ACharacter>& Weak : Occupants)
	{
		if (ACharacter* C = Weak.Get())
		{
			LeaveClimb(C);
		}
	}
	Occupants.Reset();
	Super::EndPlay(Reason);
}

void ABRMKLadderVolume::EnterClimb(ACharacter* Character)
{
	UCharacterMovementComponent* Move = Character ? Character->GetCharacterMovement() : nullptr;
	if (Move == nullptr)
	{
		return;
	}
	Move->SetMovementMode(MOVE_Flying);
	UE_LOG(LogBRMKLadder, Verbose, TEXT("climb enter: %s"), *Character->GetName());
}

void ABRMKLadderVolume::LeaveClimb(ACharacter* Character)
{
	UCharacterMovementComponent* Move = Character ? Character->GetCharacterMovement() : nullptr;
	if (Move == nullptr)
	{
		return;
	}
	// Turn flying off ONLY if we turned it on. Otherwise we could break some
	// other state the character got into by its own means.
	if (Move->MovementMode == MOVE_Flying)
	{
		Move->SetMovementMode(MOVE_Falling);
	}
}

void ABRMKLadderVolume::HandleBeginOverlap(UPrimitiveComponent* /*OverlappedComp*/,
	AActor* Other, UPrimitiveComponent* /*OtherComp*/, int32 /*OtherBodyIndex*/,
	bool /*bFromSweep*/, const FHitResult& /*Sweep*/)
{
	ACharacter* Character = Cast<ACharacter>(Other);
	if (Character == nullptr)
	{
		return;
	}
	Occupants.AddUnique(Character);
	EnterClimb(Character);
}

void ABRMKLadderVolume::HandleEndOverlap(UPrimitiveComponent* /*OverlappedComp*/,
	AActor* Other, UPrimitiveComponent* /*OtherComp*/, int32 /*OtherBodyIndex*/)
{
	ACharacter* Character = Cast<ACharacter>(Other);
	if (Character == nullptr)
	{
		return;
	}
	Occupants.RemoveAll([Character](const TWeakObjectPtr<ACharacter>& W)
	{
		return !W.IsValid() || W.Get() == Character;
	});
	LeaveClimb(Character);
}

void ABRMKLadderVolume::SetBoxExtent(FVector NewExtent)
{
	if (Trigger != nullptr)
	{
		Trigger->SetBoxExtent(NewExtent, true);
	}
}

FVector ABRMKLadderVolume::GetBoxExtent() const
{
	return Trigger != nullptr ? Trigger->GetUnscaledBoxExtent() : FVector::ZeroVector;
}

int32 ABRMKLadderVolume::GetOccupantCount() const
{
	int32 Count = 0;
	for (const TWeakObjectPtr<ACharacter>& W : Occupants)
	{
		if (W.IsValid())
		{
			++Count;
		}
	}
	return Count;
}
